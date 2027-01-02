// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section *
[[ftl::hooks(lib_range_assign = __ftl_range_assign, lib_vec_assign_il = __ftl_vec_assign_il,
             lib_vec_copy_assign = __ftl_vec_copy_assign)]];
template <class C> struct __ftl_contig_iter {
  using __ftl_lazy_class = void;
  using iterator_concept = contiguous_iterator_tag;
  using iterator_category = random_access_iterator_tag;
  using value_type = remove_cv_t<C>;
  using difference_type = long;
  using pointer = C*;
  using reference = C&;
  C* p = nullptr;
  using __ftl_flip = conditional_t<is_const_v<C>, remove_const_t<C>, const C>;
  constexpr __ftl_contig_iter() = default;
  constexpr explicit __ftl_contig_iter(C* q) noexcept : p(q) {}
  template <class U> requires (is_same_v<C, const U> && !is_same_v<C, U>)
  constexpr __ftl_contig_iter(__ftl_contig_iter<U> i) noexcept : p(i.p) {}
  constexpr C& operator*() const noexcept { return *p; }
  constexpr C* operator->() const noexcept { return p; }
  constexpr __ftl_contig_iter& operator++() noexcept { ++p; return *this; }
  constexpr __ftl_contig_iter& operator--() noexcept { --p; return *this; }
  constexpr __ftl_contig_iter operator++(int) noexcept { auto i = *this; ++p; return i; }
  constexpr __ftl_contig_iter operator--(int) noexcept { auto i = *this; --p; return i; }
  constexpr C& operator[](int n) const noexcept { return p[n]; }
  constexpr __ftl_contig_iter& operator+=(int n) noexcept { p += n; return *this; }
  constexpr __ftl_contig_iter& operator-=(int n) noexcept { p -= n; return *this; }
  constexpr __ftl_contig_iter operator+(int n) const noexcept { return __ftl_contig_iter(p + n); }
  constexpr __ftl_contig_iter operator-(int n) const noexcept { return __ftl_contig_iter(p - n); }
  friend constexpr __ftl_contig_iter operator+(int n, __ftl_contig_iter i) noexcept { return __ftl_contig_iter(i.p + n); }
  constexpr C& operator[](long n) const noexcept { return p[n]; }
  constexpr __ftl_contig_iter& operator+=(long n) noexcept { p += n; return *this; }
  constexpr __ftl_contig_iter& operator-=(long n) noexcept { p -= n; return *this; }
  constexpr __ftl_contig_iter operator+(long n) const noexcept { return __ftl_contig_iter(p + n); }
  constexpr __ftl_contig_iter operator-(long n) const noexcept { return __ftl_contig_iter(p - n); }
  friend constexpr __ftl_contig_iter operator+(long n, __ftl_contig_iter i) noexcept { return __ftl_contig_iter(i.p + n); }
  constexpr C& operator[](unsigned long n) const noexcept { return p[n]; }
  constexpr __ftl_contig_iter& operator+=(unsigned long n) noexcept { p += n; return *this; }
  constexpr __ftl_contig_iter& operator-=(unsigned long n) noexcept { p -= n; return *this; }
  constexpr __ftl_contig_iter operator+(unsigned long n) const noexcept { return __ftl_contig_iter(p + n); }
  constexpr __ftl_contig_iter operator-(unsigned long n) const noexcept { return __ftl_contig_iter(p - n); }
  friend constexpr __ftl_contig_iter operator+(unsigned long n, __ftl_contig_iter i) noexcept { return __ftl_contig_iter(i.p + n); }
  template <class I> requires(is_same_v<I, __ftl_contig_iter> || is_same_v<I, __ftl_contig_iter<__ftl_flip>>)
  friend constexpr long operator-(I a, __ftl_contig_iter b) noexcept { return a.p - b.p; }
  template <class I> requires(is_same_v<I, __ftl_contig_iter> || is_same_v<I, __ftl_contig_iter<__ftl_flip>>)
  friend constexpr bool operator==(I a, __ftl_contig_iter b) noexcept { return a.p == b.p; }
  template <class I> requires(is_same_v<I, __ftl_contig_iter> || is_same_v<I, __ftl_contig_iter<__ftl_flip>>)
  friend constexpr bool operator!=(I a, __ftl_contig_iter b) noexcept { return a.p != b.p; }
  template <class I> requires(is_same_v<I, __ftl_contig_iter> || is_same_v<I, __ftl_contig_iter<__ftl_flip>>)
  friend constexpr bool operator<(I a, __ftl_contig_iter b) noexcept { return a.p < b.p; }
  template <class I> requires(is_same_v<I, __ftl_contig_iter> || is_same_v<I, __ftl_contig_iter<__ftl_flip>>)
  friend constexpr bool operator>(I a, __ftl_contig_iter b) noexcept { return a.p > b.p; }
  template <class I> requires(is_same_v<I, __ftl_contig_iter> || is_same_v<I, __ftl_contig_iter<__ftl_flip>>)
  friend constexpr bool operator<=(I a, __ftl_contig_iter b) noexcept { return a.p <= b.p; }
  template <class I> requires(is_same_v<I, __ftl_contig_iter> || is_same_v<I, __ftl_contig_iter<__ftl_flip>>)
  friend constexpr bool operator>=(I a, __ftl_contig_iter b) noexcept { return a.p >= b.p; }
  template <class I> requires(is_same_v<I, __ftl_contig_iter> || is_same_v<I, __ftl_contig_iter<__ftl_flip>>)
  friend constexpr auto operator<=>(I a, __ftl_contig_iter b) noexcept { return a.p <=> b.p; }
};
template <class C> using __ftl_string_iter = __ftl_contig_iter<C>;
template <class It> class reverse_iterator;
template <class T> using __ftl_rev = reverse_iterator<T*>;
template <class It> using __ftl_rev_it = reverse_iterator<It>;
template <class T> constexpr __ftl_rev<T> __ftl_make_rev(T* p) { return __ftl_rev<T>(p); }
inline bool __ftl_sv_eq(const char* a, long an, const char* b, long bn) {
  if (an != bn) return false;
#if defined(__aarch64__)
  if (bn >= 32) return __ftl_memeq32(a, b, bn);
#else
  if ((__builtin_ftl_isa() & 256) && bn >= 32) return __ftl_memeq32(a, b, bn);
#endif
  if (bn >= 8) {
    if (bn > 16) return __ftl_memeq_long(a, b, bn);
    unsigned long a0, b0, a1, b1;
    __builtin_memcpy(&a0, a, 8), __builtin_memcpy(&b0, b, 8);
    __builtin_memcpy(&a1, a + bn - 8, 8), __builtin_memcpy(&b1, b + bn - 8, 8);
    return ((a0 ^ b0) | (a1 ^ b1)) == 0;
  }
  return __ftl_memeq(a, b, bn);
}
inline long __ftl_sv_rfind(const char* h, long n, const char* t, long m, long pos) {
  if (m > n) return -1;
  if (pos < 0 || pos > n - m) pos = n - m;
  if (m == 0) return pos;
#if defined(__aarch64__)
  if (!__builtin_is_constant_evaluated()) {
    for (long i = pos; i >= 0; i--) {
      const char* r = (const char*)memrchr(h, (unsigned char)t[0], (unsigned long)(i + 1));
      if (!r) return -1;
      i = r - h;
      if (__ftl_memeq(r, t, m)) return i;
    }
    return -1;
  }
#endif
  for (long i = pos; i >= 0; i--)
    if (h[i] == t[0] && __ftl_memeq(h + i, t, m)) return i;
  return -1;
}
inline long __ftl_sv_rfind_char(const char* h, long n, char c, long pos) {
  if (pos < 0 || pos >= n) pos = n - 1;
  if (!__builtin_is_constant_evaluated()) {
    const char* r = (const char*)memrchr(h, (unsigned char)c, (unsigned long)(pos + 1));
    return r ? r - h : -1;
  }
  for (long i = pos; i >= 0; i--)
    if (h[i] == c) return i;
  return -1;
}
long __ftl_sv_find_bits(const char* h, long n, const char* set, long m, long pos, bool in, bool fwd) {
  unsigned long bits[4] = {0, 0, 0, 0};
  for (long k = 0; k < m; k++) {
    unsigned c = (unsigned char)set[k];
    bits[c >> 6] |= 1UL << (c & 63);
  }
  if (fwd) {
    if (pos < 0) return -1;
    for (long i = pos; i < n; i++) {
      unsigned c = (unsigned char)h[i];
      if (((bits[c >> 6] >> (c & 63)) & 1) == (unsigned long)in) return i;
    }
  } else {
    if (pos < 0 || pos >= n) pos = n - 1;
    for (long i = pos; i >= 0; i--) {
      unsigned c = (unsigned char)h[i];
      if (((bits[c >> 6] >> (c & 63)) & 1) == (unsigned long)in) return i;
    }
  }
  return -1;
}
long __ftl_sv_find_of(const char* h, long n, const char* set, long m, long pos, bool in, bool fwd) {
#if defined(__aarch64__)
  if (in && m >= 1 && m <= 4)
#else
  if ((__builtin_ftl_isa() & 256) && in && m >= 1 && m <= 4)
#endif
  {
    if (fwd) return pos < 0 || pos >= n ? -1 : __ftl_find_any32(h, pos, n, set, m);
#if defined(__aarch64__)
    return n < 1 ? -1 : __ftl_rfind_any32(h, pos < 0 || pos >= n ? n - 1 : pos, set, m);
#else
    if (n >= 128 && (pos < 0 || pos >= 127)) return __ftl_rfind_any32(h, pos < 0 || pos >= n ? n - 1 : pos, set, m);
#endif
  }
  if (in && !fwd && m >= 1 && m <= 4) {
    char a = set[0], b = set[m > 1 ? 1 : 0], c = set[m > 2 ? 2 : 0], d = set[m - 1];
    for (long i = pos < 0 || pos >= n ? n - 1 : pos; i >= 0; i--) {
      char x = h[i];
      if (x == a || x == b || x == c || x == d) return i;
    }
    return -1;
  }
  return __ftl_sv_find_bits(h, n, set, m, pos, in, fwd);
}
inline long __ftl_sv_find_char_of(const char* h, long n, char c, long pos, bool in, bool fwd) {
  if (in) return fwd ? pos < 0 || pos >= n ? -1 : __ftl_index_of(h, pos, n, c) : __ftl_sv_rfind_char(h, n, c, pos);
  if (fwd) {
    if (pos < 0) return -1;
    for (long i = pos; i < n; i++)
      if (h[i] != c) return i;
  } else {
    if (pos < 0 || pos >= n) pos = n - 1;
    for (long i = pos; i >= 0; i--)
      if (h[i] != c) return i;
  }
  return -1;
}
[[noreturn, gnu::cold, gnu::noinline]] inline void __ftl_sv_range(const char* fmt, unsigned long a, unsigned long b) {
  char m[160], *o = m;
  for (unsigned long v = a; *fmt; fmt++) {
    if (*fmt != '%') {
      *o++ = *fmt;
      continue;
    }
    char d[20];
    int k = 0;
    do d[k++] = char('0' + v % 10); while (v /= 10);
    while (k) *o++ = d[--k];
    fmt += 2, v = b;
  }
  *o = 0;
  throw out_of_range(m);
}
[[ftl::hooks(sv_data = __p, sv_size = __n)]];
template <class It, class End, class C> concept __ftl_sv_iter = contiguous_iterator<It> && sized_sentinel_for<End, It>
    && is_same_v<iter_value_t<It>, C> && !is_convertible_v<End, unsigned long>;
template <class T> inline constexpr bool __ranges_enable_borrowed_range = !is_const_v<T> && requires { typename T::__ftl_borrows; };
template <class T> concept __ftl_size_int = is_integral_v<remove_cvref_t<T>> && !is_same_v<remove_cvref_t<T>, bool>;
template <class R> concept __ftl_msize = requires(R& r) { { r.size() } -> __ftl_size_int; };
template <class R> concept __ftl_asize = requires(R& r) { { size(r) } -> __ftl_size_int; };
template <class R, class It, class End> concept __ftl_rsized = __ftl_msize<R> || __ftl_asize<R> || sized_sentinel_for<End, It>;
template <class R, class It, class End, class C> concept __ftl_sv_range = contiguous_iterator<It> && is_same_v<iter_value_t<It>, C>
    && __ftl_rsized<R, It, End>;
template <class R, class C, class SV, class S> concept __ftl_sv_from_range = !is_same_v<remove_cvref_t<R>, SV>
    && !is_same_v<remove_cvref_t<R>, S> && requires(R& r) { begin(r); end(r); }
    && __ftl_sv_range<R, decltype(begin(declval<R&>())), decltype(end(declval<R&>())), C> && !is_convertible_v<R, const C*>
    && !requires(remove_cvref_t<R>& d) { d.operator SV(); };
template <class R> constexpr auto __ftl_sv_rdata(R& r) {
  if constexpr (requires { r.data(); }) return r.data();
  else return to_address(begin(r));
}
template <class R> constexpr unsigned long __ftl_sv_rsize(R& r) {
  if constexpr (__ftl_msize<R>) return r.size();
  else if constexpr (__ftl_asize<R>) return size(r);
  else return (unsigned long)(end(r) - begin(r));
}
class string_view {
 public:
  const char* __p;
  unsigned long __n;
  typedef char value_type;
  typedef void __ftl_borrows;
  typedef char* pointer;
  typedef const char* const_pointer;
  typedef char& reference;
  typedef const char& const_reference;
  typedef const char* iterator;
  typedef const char* const_iterator;
  typedef char_traits<char> traits_type;
  typedef __ftl_rev<const char> reverse_iterator;
  typedef __ftl_rev<const char> const_reverse_iterator;
  typedef unsigned long size_type;
  typedef long difference_type;
  static constexpr unsigned long npos = (unsigned long)-1;
  constexpr string_view() noexcept : __p(nullptr), __n(0) {}
  constexpr string_view(const char* p, unsigned long n) : __p(p), __n(n) {}
  constexpr string_view(const char* p) : __p(p), __n(strlen(p)) {}
  string_view(decltype(nullptr)) = delete;
  template <class It, class End> requires __ftl_sv_iter<It, End, char>
  constexpr string_view(It f, End l) : __p(to_address(f)), __n(l - f) {}
  template <class R> requires __ftl_sv_from_range<R, char, string_view, string>
  constexpr explicit string_view(R&& r) : __p(__ftl_sv_rdata(r)), __n(__ftl_sv_rsize(r)) {}
  string_view(const string& s) noexcept : __p(s.data()), __n(s.size()) {}
  constexpr const char* begin() const { return __p; }
  constexpr const char* end() const { return __p + __n; }
  constexpr const char* cbegin() const { return __p; }
  constexpr const char* cend() const { return __p + __n; }
  __ftl_rev<const char> rbegin() const { return __ftl_make_rev(__p + __n); }
  __ftl_rev<const char> rend() const { return __ftl_make_rev(__p); }
  __ftl_rev<const char> crbegin() const { return __ftl_make_rev(__p + __n); }
  __ftl_rev<const char> crend() const { return __ftl_make_rev(__p); }
  constexpr unsigned long size() const { return __n; }
  constexpr unsigned long length() const { return __n; }
  constexpr unsigned long max_size() const { return 0x3ffffffffffffffbUL; }
  constexpr bool empty() const { return __n == 0; }
  constexpr const char& operator[](unsigned long i) const { return __p[(__builtin_ftl_hardened() ? __ftl_hard_index((long)i, (long)__n) : (long)i)]; }
  constexpr const char& at(unsigned long i) const {
    if (i >= __n) __ftl_sv_range("basic_string_view::at: __pos (which is %lu) >= this->size() (which is %lu)", i, __n);
    return __p[i];
  }
  constexpr const char& front() const { return __p[(__builtin_ftl_hardened() ? __ftl_hard_index((long)0, (long)__n) : (long)0)]; }
  constexpr const char& back() const { return __p[(__builtin_ftl_hardened() ? __ftl_hard_index((long)(__n - 1), (long)__n) : (long)(__n - 1))]; }
  constexpr const char* data() const { return __p; }
  constexpr void remove_prefix(unsigned long k) { __p += k; __n -= k; }
  constexpr void remove_suffix(unsigned long k) { __n -= k; }
  constexpr void swap(string_view& o) {
    string_view t = *this;
    *this = o;
    o = t;
  }
  unsigned long copy(char* d, unsigned long k, unsigned long pos = 0) const {
    if (pos > __n) __ftl_sv_range("basic_string_view::copy: __pos (which is %lu) > __size (which is %lu)", pos, __n);
    if (k > __n - pos) k = __n - pos;
    memcpy(d, __p + pos, k);
    return k;
  }
  constexpr string_view substr(unsigned long pos = 0, unsigned long k = (unsigned long)-1) const {
    if (pos > __n) __ftl_sv_range("basic_string_view::substr: __pos (which is %lu) > __size (which is %lu)", pos, __n);
    if (k > __n - pos) k = __n - pos;
    return string_view(__p + pos, k);
  }
  constexpr int compare(string_view o) const noexcept { return __ftl_cmp_bytes(__p, __n, o.__p, o.__n); }
  constexpr int compare(unsigned long p1, unsigned long n1, string_view o) const { return substr(p1, n1).compare(o); }
  constexpr int compare(unsigned long p1, unsigned long n1, string_view o, unsigned long p2, unsigned long n2) const {
    return substr(p1, n1).compare(o.substr(p2, n2));
  }
  constexpr int compare(const char* s) const { return compare(string_view(s)); }
  constexpr int compare(unsigned long p1, unsigned long n1, const char* s) const { return substr(p1, n1).compare(string_view(s)); }
  constexpr int compare(unsigned long p1, unsigned long n1, const char* s, unsigned long n2) const {
    return substr(p1, n1).compare(string_view(s, n2));
  }
  constexpr bool starts_with(string_view x) const { return __n >= x.__n && __ftl_memeq(__p, x.__p, x.__n); }
  constexpr bool starts_with(char c) const { return __n && __p[0] == c; }
  constexpr bool starts_with(const char* s) const { return starts_with(string_view(s)); }
  constexpr bool ends_with(string_view x) const { return __n >= x.__n && __ftl_memeq(__p + __n - x.__n, x.__p, x.__n); }
  constexpr bool ends_with(char c) const { return __n && __p[__n - 1] == c; }
  constexpr bool ends_with(const char* s) const { return ends_with(string_view(s)); }
  constexpr bool contains(string_view x) const { return __ftl_find_raw(__p, __n, x.__p, x.__n, 0) >= 0; }
  constexpr bool contains(char c) const { return __ftl_find_raw(__p, __n, &c, 1, 0) >= 0; }
  constexpr bool contains(const char* s) const { return contains(string_view(s)); }
  constexpr unsigned long find(string_view x, unsigned long pos = 0) const { return __ftl_find_raw(__p, __n, x.__p, x.__n, pos); }
  constexpr unsigned long find(char c, unsigned long pos = 0) const {
    if (pos >= __n) return -1;
    return __ftl_index_of(__p, pos, __n, c);
  }
  constexpr unsigned long find(const char* s, unsigned long pos, unsigned long k) const { return __ftl_find_raw(__p, __n, s, k, pos); }
  constexpr unsigned long find(const char* s, unsigned long pos = 0) const { return __ftl_find_raw(__p, __n, s, strlen(s), pos); }
  constexpr unsigned long rfind(string_view x, unsigned long pos = (unsigned long)-1) const { return __ftl_sv_rfind(__p, __n, x.__p, x.__n, pos); }
  constexpr unsigned long rfind(char c, unsigned long pos = (unsigned long)-1) const { return __ftl_sv_rfind_char(__p, __n, c, pos); }
  constexpr unsigned long rfind(const char* s, unsigned long pos, unsigned long k) const { return __ftl_sv_rfind(__p, __n, s, k, pos); }
  constexpr unsigned long rfind(const char* s, unsigned long pos = (unsigned long)-1) const { return __ftl_sv_rfind(__p, __n, s, strlen(s), pos); }
  constexpr unsigned long find_first_of(string_view x, unsigned long pos = 0) const { return __ftl_sv_find_of(__p, __n, x.__p, x.__n, pos, true, true); }
  constexpr unsigned long find_first_of(char c, unsigned long pos = 0) const { return __ftl_sv_find_char_of(__p, __n, c, pos, true, true); }
  constexpr unsigned long find_first_of(const char* s, unsigned long pos, unsigned long k) const { return __ftl_sv_find_of(__p, __n, s, k, pos, true, true); }
  constexpr unsigned long find_first_of(const char* s, unsigned long pos = 0) const { return __ftl_sv_find_of(__p, __n, s, strlen(s), pos, true, true); }
  constexpr unsigned long find_last_of(string_view x, unsigned long pos = (unsigned long)-1) const { return __ftl_sv_find_of(__p, __n, x.__p, x.__n, pos, true, false); }
  constexpr unsigned long find_last_of(char c, unsigned long pos = (unsigned long)-1) const { return __ftl_sv_find_char_of(__p, __n, c, pos, true, false); }
  constexpr unsigned long find_last_of(const char* s, unsigned long pos, unsigned long k) const { return __ftl_sv_find_of(__p, __n, s, k, pos, true, false); }
  constexpr unsigned long find_last_of(const char* s, unsigned long pos = (unsigned long)-1) const { return __ftl_sv_find_of(__p, __n, s, strlen(s), pos, true, false); }
  constexpr unsigned long find_first_not_of(string_view x, unsigned long pos = 0) const { return __ftl_sv_find_of(__p, __n, x.__p, x.__n, pos, false, true); }
  constexpr unsigned long find_first_not_of(char c, unsigned long pos = 0) const { return __ftl_sv_find_char_of(__p, __n, c, pos, false, true); }
  constexpr unsigned long find_first_not_of(const char* s, unsigned long pos, unsigned long k) const { return __ftl_sv_find_of(__p, __n, s, k, pos, false, true); }
  constexpr unsigned long find_first_not_of(const char* s, unsigned long pos = 0) const { return __ftl_sv_find_of(__p, __n, s, strlen(s), pos, false, true); }
  constexpr unsigned long find_last_not_of(string_view x, unsigned long pos = (unsigned long)-1) const { return __ftl_sv_find_of(__p, __n, x.__p, x.__n, pos, false, false); }
  constexpr unsigned long find_last_not_of(char c, unsigned long pos = (unsigned long)-1) const { return __ftl_sv_find_char_of(__p, __n, c, pos, false, false); }
  constexpr unsigned long find_last_not_of(const char* s, unsigned long pos, unsigned long k) const { return __ftl_sv_find_of(__p, __n, s, k, pos, false, false); }
  constexpr unsigned long find_last_not_of(const char* s, unsigned long pos = (unsigned long)-1) const { return __ftl_sv_find_of(__p, __n, s, strlen(s), pos, false, false); }
};
inline bool operator==(string_view a, string_view b) { return __ftl_sv_eq(a.__p, a.__n, b.__p, b.__n); }
inline bool operator!=(string_view a, string_view b) { return !__ftl_sv_eq(a.__p, a.__n, b.__p, b.__n); }
inline bool operator<(string_view a, string_view b) { return __ftl_cmp_bytes(a.__p, a.__n, b.__p, b.__n) < 0; }
inline bool operator>(string_view a, string_view b) { return __ftl_cmp_bytes(a.__p, a.__n, b.__p, b.__n) > 0; }
inline bool operator<=(string_view a, string_view b) { return __ftl_cmp_bytes(a.__p, a.__n, b.__p, b.__n) <= 0; }
inline bool operator>=(string_view a, string_view b) { return __ftl_cmp_bytes(a.__p, a.__n, b.__p, b.__n) >= 0; }
template <class C, class Tr> class __ftl_ustring_view;
template <class C, class Tr = char_traits<C>> using basic_string_view = string_view;
template <class Tr> basic_ostream<char, Tr>& operator<<(basic_ostream<char, Tr>& os, string_view s);
inline string_view operator""sv(const char* s, unsigned long n) { return string_view(s, n); }
template <class It> requires (__ftl_direct_v<It> && is_same_v<remove_const_t<__ftl_elem_t<It>>, char>)
inline void __ftl_range_assign(string& v, reverse_iterator<It> f, reverse_iterator<It> l) {
  v.assign(__ftl_raw_it(l.base()), f.base() - l.base());
  __ftl_reverse(v.data(), v.size(), 1);
}
inline void __ftl_range_assign(string& v, string_view s, unsigned long pos, unsigned long n = (unsigned long)-1) {
  s = s.substr(pos, n);
  v.assign(s.data(), s.size());
}
template <class It> constexpr bool __ftl_fwd17() {
  if constexpr (is_pointer_v<It>) return true;
  else if constexpr (requires { It::__ftl_in1_v; }) {
    if constexpr (It::__ftl_in1_v) return false;
    else return __builtin_ftl_lvalue(*declval<It&>());
  } else if constexpr (requires { typename It::iterator_category; }) return !is_same_v<typename It::iterator_category, input_iterator_tag>;
  else if constexpr (requires { typename It::iterator_concept; }) return false;
  else return __builtin_ftl_lvalue(*declval<It&>());
}
template <class It> constexpr bool __ftl_fwd20() {
  if constexpr (requires { It::__ftl_in1_v; }) return !It::__ftl_in1_v;
  else if constexpr (requires { typename It::iterator_concept; }) return is_base_of_v<forward_iterator_tag, typename It::iterator_concept>;
  else return __ftl_fwd17<It>();
}
template <class T, class It> void __ftl_vec_extend(vector<T>& v, It f, It l, unsigned long k) {
  if constexpr (__ftl_wrapped_v<It>) return __ftl_vec_extend(v, f.p, l.p, k);
  else {
  __ftl_vec* r = (__ftl_vec*)(void*)&v;
  T* d = (T*)r->p + r->n;
  if constexpr (__ftl_direct_v<It> && is_same_v<remove_const_t<__ftl_elem_t<It>>, T> && is_trivially_constructible_v<T, decltype(*f)>) {
    if (k) __builtin_memcpy((void*)d, (const void*)__ftl_raw_it(f), k * sizeof(T));
    r->n += (long)k;
  } else if constexpr (is_scalar_v<T>) {
    constexpr bool ok = is_constructible_v<T, decltype(*f)>;
    constexpr bool drops = is_pointer_v<T> && is_convertible_v<decltype(*f), const volatile remove_pointer_t<T>*>;
    static_assert(ok || !drops, "invalid conversion of the range's element to the vector's pointer element type (it drops a qualifier)");
    static_assert(ok || drops, "invalid conversion of the range's element to the vector's element type (no direct-initialization of the element from it)");
    if constexpr (requires { typename It::__ftl_seg; })
      for (long i = 0, m; i < (long)k; i += m, f += m) {
        m = f.last - f.cur < (long)k - i ? f.last - f.cur : (long)k - i;
        for (long j = 0; j < m; j++) d[i + j] = static_cast<T>(f.cur[j]);
      }
    else if constexpr (__ftl_direct_v<It>) for (unsigned long i = 0; i < k; i++) d[i] = static_cast<T>(f[i]);
    else for (unsigned long i = 0; i < k; i++, (void)++f) d[i] = static_cast<T>(*f);
    r->n += (long)k;
  } else if constexpr (is_rvalue_reference_v<decltype(*f)> && is_move_constructible_v<T>) {
    for (; f != l; ++f) v.emplace_back(*f);
  } else {
    for (; f != l; ++f, (void)++d) {
      ::new ((void*)d) T(*f);
      r->n++;
    }
  }
  }
}
template <class V, class It, bool R20 = false> requires requires(It i) { *i; ++i; i != i; } void __ftl_range_assign(V& v, It f, It l) {
  if constexpr (__ftl_wrapped_v<It>) return __ftl_range_assign<V, decltype(f.p), R20>(v, f.p, l.p);
  using E = remove_cvref_t<decltype(*f)>;
  if constexpr (is_same_v<V, string> && __ftl_direct_v<It> && sizeof(E) == 1 && (is_integral_v<E> || is_enum_v<E>)
                && !is_same_v<E, bool> && is_convertible_v<E, char>) {
    v.assign((const char*)__ftl_raw_it(f), (unsigned long)(l - f));
    return;
  }
  if constexpr (is_same_v<V, string> && __ftl_seg_v<It> && is_same_v<remove_cvref_t<decltype(*f)>, char>) {
    const auto count = static_cast<unsigned long>(l - f);
    v.resize_and_overwrite(count, [&](char* target, unsigned long) {
      std::copy(f, l, target);
      return count;
    });
    return;
  }
  v.clear();
  if constexpr (requires(long n) { f.__take_rest(l, n); } && sizeof(typename V::value_type) == 1
                && !is_same_v<typename V::value_type, bool>) {
    long n = 0;
    if (const char* p = f.__take_rest(l, n)) {
      do v.insert(v.end(), p, p + n);
      while ((p = f.__take_rest(l, n)));
      return;
    }
  }
  if constexpr (is_same_v<V, vector<typename V::value_type>> && (R20 ? __ftl_fwd20<It>() : __ftl_fwd17<It>())) {
    unsigned long n = 0;
    if constexpr (requires { l - f; }) n = (unsigned long)(l - f);
    else for (It i = f; i != l; ++i) ++n;
    if (!n) return;
    if constexpr (is_move_constructible_v<typename V::value_type>) v.reserve(n);
    else v.__fresh(n);
    if constexpr (is_class_v<typename V::value_type>) try {
        __ftl_vec_extend(v, f, l, n);
      } catch (...) {
        v.clear();
        throw;
      }
    else __ftl_vec_extend(v, f, l, n);
  } else {
    if constexpr (__ftl_direct_v<It>) {
      if (l - f > 0) v.reserve((unsigned long)(l - f));
    } else if constexpr (R20 ? __ftl_fwd20<It>() : __ftl_fwd17<It>()) {
      unsigned long n = 0;
      for (It i = f; i != l; ++i) ++n;
      if (n) v.reserve(n);
    }
    if constexpr (is_class_v<typename V::value_type>) try {
        for (; f != l; ++f) v.emplace_back(*f);
      } catch (...) {
        v.clear();
        throw;
      }
    else for (; f != l; ++f) v.push_back(*f);
  }
}
template <class V, class R> void __ftl_range_assign(V& v, from_range_t, R&& r) {
  if constexpr (is_same_v<decltype(__ftl_rb(r)), decltype(__ftl_re(r))>) __ftl_range_assign<V, decltype(__ftl_rb(r)), true>(v, __ftl_rb(r), __ftl_re(r));
  else v.append_range(r);
}
template <class T, class It, bool R20 = false, bool Copy = false> void __ftl_vec_assign(vector<T>& v, It f, It l) {
  if constexpr (__ftl_wrapped_v<It>) return __ftl_vec_assign<T, decltype(f.p), R20, Copy>(v, f.p, l.p);
  constexpr bool bytes = __ftl_direct_v<It> && is_trivially_copyable_v<T> && is_same_v<remove_cv_t<__ftl_elem_t<It>>, T>;
  if constexpr (R20 ? __ftl_fwd20<It>() : __ftl_fwd17<It>()) {
    unsigned long n = 0;
    if constexpr (requires { l - f; }) n = (unsigned long)(l - f);
    else for (It i = f; i != l; ++i) ++n;
    if (n > v.capacity()) {
      vector<T> t;
      t.reserve(n);
      __ftl_vec_extend(t, f, l, n);
      if constexpr (Copy) v.__ftl_shrink(0);
      v.swap(t);
      return;
    }
    unsigned long s = v.size(), k = n < s ? n : s;
    if constexpr (bytes) {
      if (k) memmove((void*)v.data(), (const void*)__ftl_raw_it(f), k * sizeof(T));
      f += k;
    } else if constexpr (is_scalar_v<T> && __ftl_direct_v<It>) {
      T* d = v.data();
      for (unsigned long i = 0; i < k; ++i) d[i] = f[i];
      f += k;
    } else {
      T* d = v.data();
      for (unsigned long i = 0; i < k; ++i, (void)++f) d[i] = *f;
    }
    if (n < s) {
      if constexpr (Copy) v.__ftl_shrink((long)n);
      else v.erase(typename vector<T>::const_iterator(v.data() + n), v.cend());
    } else __ftl_vec_extend(v, f, l, n - k);
  } else {
    unsigned long s = v.size(), k = 0;
    T* d = v.data();
    for (; f != l && k < s; ++f, (void)++k) d[k] = *f;
    if (k < s) v.erase(typename vector<T>::const_iterator(v.data() + k), v.cend());
    else for (; f != l; ++f) v.emplace_back(*f);
  }
}
template <class T> void __ftl_vec_assign_il(vector<T>& v, initializer_list<type_identity_t<T>> il) { __ftl_vec_assign(v, il.begin(), il.end()); }
template <class T> void __ftl_vec_copy_assign(vector<T>& v, const vector<T>& o) {
  if (&v != &o) __ftl_vec_assign<T, const T*, false, true>(v, o.data(), o.data() + o.size());
}
template <class T> void __ftl_vec_assign_n(vector<T>& v, unsigned long n, const type_identity_t<T>& x) {
  if (n > v.capacity()) {
    vector<T> t(n, x);
    v.swap(t);
    return;
  }
  unsigned long s = v.size();
  T* d = v.data();
  for (unsigned long k = 0; k < n && k < s; ++k) d[k] = x;
  if (n < s) v.erase(typename vector<T>::const_iterator(v.data() + n), v.cend());
  else for (unsigned long k = s; k < n; ++k) v.push_back(x);
}
template <class T> constexpr bool __ftl_is_tup = false;
template <class... Ts> constexpr bool __ftl_is_tup<tuple<Ts...>> = true;
template <class It, class C> void __ftl_sort_tup(It first, It last, C c);
template <bool im = false, class T, class F>
void __ftl_staged(__ftl_contig_iter<T> first, __ftl_contig_iter<T> last, F f) {
  static_assert(!is_const_v<T> || is_move_assignable_v<T>, "sorting requires writable elements");
  f(first.p, last.p);
}
template <bool im = false, class It, class F> void __ftl_staged(It first, It last, F f) {
  using V = __ftl_val_t<It>;
  static_assert(is_assignable_v<decltype(*first), V&&>, "sorting requires writable elements");
  vector<V> t;
  if constexpr (requires { last - first; }) t.reserve((unsigned long)(last - first));
  for (It i = first; i != last; ++i) {
    if constexpr (im) t.push_back(V(__ftl_imove(i)));
    else t.push_back(V(__ftl_deref_move(i)));
  }
  f(t.data(), t.data() + t.size());
  long k = 0;
  for (It i = first; i != last; ++i) *i = static_cast<V&&>(t[k++]);
}
template <class It, class... C> void __ftl_sort_any(It first, It last, C... c) {
  if constexpr (!__ftl_is_tup<remove_cvref_t<decltype(*first)>> || __builtin_ftl_lvalue(*first))
    __ftl_staged(first, last, [&](auto* b, auto* e) { std::sort(b, e, c...); });
  else if constexpr (sizeof...(C)) __ftl_sort_tup(first, last, c...);
  else __ftl_sort_tup(first, last, [](const auto& x, const auto& y) { return x < y; });
}

//@section array span spanstream mdspan functional ranges chrono format print regex thread iostream istream ostream sstream
[[ftl::hooks(array_elems = __a, lib_array = array)]];
template <class T> constexpr bool __ftl_bits_eq = !is_volatile_v<T>
    && (is_integral_v<T> || is_pointer_v<T> || is_same_v<remove_cv_t<T>, byte>);
template <unsigned long B> bool __ftl_bits_same(const char* a, const char* b) {
  if constexpr (B <= 16) return !__builtin_memcmp(a, b, B);
  else if constexpr (B > 64) {
    unsigned long x, y;
    __builtin_memcpy(&x, a, 8), __builtin_memcpy(&y, b, 8);
    return x == y && __ftl_sv_eq(a + 8, (long)B - 8, b + 8, (long)B - 8);
  } else {
    unsigned long d = 0, x, y;
    for (unsigned long i = 0; i + 8 <= B; i += 8) {
      __builtin_memcpy(&x, a + i, 8), __builtin_memcpy(&y, b + i, 8);
      d |= x ^ y;
    }
    __builtin_memcpy(&x, a + B - 8, 8), __builtin_memcpy(&y, b + B - 8, 8);
    return (d | (x ^ y)) == 0;
  }
}
template <class T, unsigned long N> unsigned long __ftl_first_diff(const T* a, const T* b) {
  constexpr unsigned long B = N * sizeof(T), W = B <= 64 ? B : 8;
  const char *p = (const char*)a, *q = (const char*)b;
  unsigned long i = 0, x, y;
  for (; i + 8 <= W; i += 8) {
    __builtin_memcpy(&x, p + i, 8), __builtin_memcpy(&y, q + i, 8);
    if (x != y) return (i + (unsigned long)(__builtin_ctzll(x ^ y) >> 3)) / sizeof(T);
  }
  if constexpr (B > 64) return (8 + (unsigned long)__ftl_mismatch(p + 8, q + 8, (long)B - 8)) / sizeof(T);
  i /= sizeof(T);
  while (i < N && a[i] == b[i]) i++;
  return i;
}
template <class T, unsigned long N>
struct array {
  using __ftl_lazy_members = void;
  typedef T value_type;
  typedef unsigned long size_type;
  typedef long difference_type;
  typedef T& reference;
  typedef const T& const_reference;
  typedef T* pointer;
  typedef const T* const_pointer;
  typedef T* iterator;
  typedef const T* const_iterator;
  typedef __ftl_rev<T> reverse_iterator;
  typedef __ftl_rev<const T> const_reverse_iterator;
  T __a[N];
  T& operator[](long i) { return __a[(__builtin_ftl_hardened() ? __ftl_hard_index((long)i, (long)N) : (long)i)]; }
  const T& operator[](long i) const { return __a[(__builtin_ftl_hardened() ? __ftl_hard_index((long)i, (long)N) : (long)i)]; }
  T& at(long i) {
    if ((unsigned long)i >= N) __ftl_oor_fail("array::at: __n", "", " (which is ", (unsigned long)i, ") >= _Nm (which is ", N);
    return __a[i];
  }
  const T& at(long i) const { return const_cast<array*>(this)->at(i); }
  unsigned long size() const { return N; }
  bool empty() const { return N == 0; }
  T* begin() { return &__a[0]; }
  T* end() { return &__a[0] + N; }
  const T* begin() const { return &__a[0]; }
  const T* end() const { return &__a[0] + N; }
  const T* cbegin() const { return &__a[0]; }
  const T* cend() const { return &__a[0] + N; }
  unsigned long max_size() const { return N; }
  void swap(array& o) noexcept(N == 0 || is_nothrow_swappable_v<T>) {
    for (unsigned long i = 0; i < N; i++) __ftl_adl_swap(__a[i], o.__a[i]);
  }
  friend void swap(array& x, array& y) noexcept(N == 0 || is_nothrow_swappable_v<T>) requires(N > 0 && !__ftl_movable_v<T> && is_swappable_v<T>) {
    x.swap(y);
  }
  T* data() { return &__a[0]; }
  T& front() { return __a[0]; }
  T& back() { return __a[N - 1]; }
  const T* data() const { return &__a[0]; }
  const T& front() const { return __a[0]; }
  const T& back() const { return __a[N - 1]; }
  void fill(const T& v) {
    for (unsigned long i = 0; i < N; i++) __a[i] = v;
  }
  __ftl_rev<T> rbegin() { return __ftl_make_rev(&__a[0] + N); }
  __ftl_rev<T> rend() { return __ftl_make_rev(&__a[0]); }
  __ftl_rev<const T> rbegin() const { return __ftl_make_rev(&__a[0] + N); }
  __ftl_rev<const T> rend() const { return __ftl_make_rev(&__a[0]); }
  __ftl_rev<const T> crbegin() const { return __ftl_make_rev(&__a[0] + N); }
  __ftl_rev<const T> crend() const { return __ftl_make_rev(&__a[0]); }
  bool operator==(const array& o) const {
//@cuda
    if constexpr (__ftl_bits_eq<T> && N > 1 && (N >= 8 || N * sizeof(T) <= 16) && !__builtin_ftl_device())
//@else
    if constexpr (__ftl_bits_eq<T> && N > 1 && (N >= 8 || N * sizeof(T) <= 16))
//@end-cuda
      if (!__builtin_is_constant_evaluated())
        return __ftl_bits_same<N * sizeof(T)>((const char*)&__a[0], (const char*)&o.__a[0]);
    for (unsigned long i = 0; i < N; i++)
      if (!(__a[i] == o.__a[i])) return false;
    return true;
  }
  bool operator<(const array& o) const requires __ftl_lt_el<T> {
    if constexpr (__ftl_bits_eq<T> && N >= 8)
      if (!__builtin_is_constant_evaluated()) {
        unsigned long k = __ftl_first_diff<remove_cv_t<T>, N>(&__a[0], &o.__a[0]);
        return k < N && __a[k] < o.__a[k];
      }
    for (unsigned long i = 0; i < N; i++)
      if (int c = __ftl_lt_step(__a[i], o.__a[i])) return c < 0;
    return false;
  }
  auto operator<=>(const array& o) const requires requires(const T& x) { x < x; } {
    using R = decltype(__ftl_tup3w(declval<const T&>(), declval<const T&>()));
    if constexpr (__ftl_bits_eq<T> && N >= 8)
      if (!__builtin_is_constant_evaluated()) {
        unsigned long k = __ftl_first_diff<remove_cv_t<T>, N>(&__a[0], &o.__a[0]);
        return k < N ? __ftl_tup3w(__a[k], o.__a[k]) : R(strong_ordering::equal);
      }
    for (unsigned long i = 0; i < N; i++)
      if (R c = __ftl_tup3w(__a[i], o.__a[i]); c != 0) return c;
    return R(strong_ordering::equal);
  }
};
template <unsigned long I, class T, unsigned long N> constexpr enable_if_t<(I < N), T>& get(array<T, N>& a) noexcept { return __builtin_ftl_field<I>(a); }
template <unsigned long I, class T, unsigned long N> constexpr const enable_if_t<(I < N), T>& get(const array<T, N>& a) noexcept { return __builtin_ftl_field<I>(a); }
template <unsigned long I, class T, unsigned long N>
constexpr enable_if_t<(I < N), T>&& get(array<T, N>&& a) noexcept { return __builtin_ftl_field<I>(static_cast<array<T, N>&&>(a)); }
template <unsigned long I, class T, unsigned long N>
constexpr const enable_if_t<(I < N), T>&& get(const array<T, N>&& a) noexcept { return __builtin_ftl_field<I>(static_cast<const array<T, N>&&>(a)); }
template <class T, unsigned long N, unsigned long... I>
constexpr array<remove_cv_t<T>, N> __ftl_to_array(T (&a)[N], index_sequence<I...>) { return {{a[I]...}}; }
template <class T, unsigned long N, unsigned long... I>
constexpr array<remove_cv_t<T>, N> __ftl_to_array_mv(T (&a)[N], index_sequence<I...>) { return {{static_cast<T&&>(a[I])...}}; }
template <class T, unsigned long N> constexpr array<remove_cv_t<T>, N> to_array(T (&a)[N]) {
  return __ftl_to_array(a, make_index_sequence<N>{});
}
template <class T, unsigned long N> constexpr array<remove_cv_t<T>, N> to_array(T (&&a)[N]) {
  return __ftl_to_array_mv(a, make_index_sequence<N>{});
}

//@section *
template <class R> constexpr bool __ftl_three_way_result = is_same_v<R, int> || is_same_v<R, strong_ordering>
    || is_same_v<R, weak_ordering> || is_same_v<R, partial_ordering>;
template <class T, class U>
auto __ftl_tup3w(const T& a, const U& b) {
  if constexpr (requires { a <=> b; a == b; requires __ftl_three_way_result<decltype(a <=> b)>; }) {
    if constexpr (is_same_v<decltype(a <=> b), int>) return (a <=> b) <=> 0;
    else return a <=> b;
  } else return a < b ? weak_ordering::less : b < a ? weak_ordering::greater : weak_ordering(0 <=> 0);
}
template <class T, class U> int __ftl_lt_step(const T& a, const U& b) {
  if constexpr (is_arithmetic_v<T> && is_arithmetic_v<U>) return a < b ? -1 : a <= b ? 0 : 1;
  else {
    auto c = __ftl_tup3w(a, b);
    return c < 0 ? -1 : c == 0 ? 0 : 1;
  }
}
template <unsigned long N, class T> struct __ftl_nth_leaf { using type = T; };
template <class I, class... Ts> struct __ftl_nth_all;
template <unsigned long... I, class... Ts> struct __ftl_nth_all<index_sequence<I...>, Ts...> : __ftl_nth_leaf<I, Ts>... {};
template <unsigned long N, class T> __ftl_nth_leaf<N, T> __ftl_nth_of(const __ftl_nth_leaf<N, T>*);
template <unsigned long N, class... Ts> struct __ftl_nth {
  using type = typename decltype(__ftl_nth_of<N>((__ftl_nth_all<make_index_sequence<sizeof...(Ts)>, Ts...>*)nullptr))::type;
};
template <class T, class... R> struct __ftl_nth<0, T, R...> { using type = T; };
template <unsigned long N, class... Ts> using __type_pack_element = typename __ftl_nth<N, Ts...>::type;
template <class L, class... Us> struct __ftl_tup_const_assignable;
template <class... Ts, class... Us> struct __ftl_tup_const_assignable<tuple<Ts...>, Us...> {
  static constexpr bool ok() {
    if constexpr (sizeof...(Ts) != sizeof...(Us)) return false;
    else return (is_assignable_v<const Ts&, Us> && ...);
  }
};
template <class L, class R, bool C> struct __ftl_tup_casv;
template <class... Ts, class... Us, bool C> struct __ftl_tup_casv<tuple<Ts...>, tuple<Us...>, C> {
  static constexpr bool ok() {
    if constexpr (sizeof...(Ts) != sizeof...(Us)) return false;
    else return (is_assignable_v<const Ts&, conditional_t<C, const Us&, Us&&>> && ...);
  }
};
template <class L, class R, bool C, bool N = false> struct __ftl_tup_asv;
template <class... Ts, class... Us, bool C, bool N> struct __ftl_tup_asv<tuple<Ts...>, tuple<Us...>, C, N> {
  static constexpr bool ok() {
    if constexpr (sizeof...(Ts) != sizeof...(Us)) return false;
    else if constexpr (N) return (is_nothrow_assignable_v<Ts&, conditional_t<C, const Us&, Us&&>> && ...);
    else return (is_assignable_v<Ts&, conditional_t<C, const Us&, Us&&>> && ...);
  }
};
struct allocator_arg_t;
template <class T, class A, class... Args> T __ftl_make_ua(const A& a, Args&&... args);
struct __ftl_tup_tag {};
template <class L> constexpr bool __ftl_tup_alloc = true;
template <class... Ts> constexpr bool __ftl_tup_alloc<tuple<allocator_arg_t, Ts...>> = false;
template <class... Ts> constexpr bool __ftl_tup_alloc<tuple<const allocator_arg_t, Ts...>> = false;
template <class L, class... Us> constexpr bool __ftl_tup_us() {
  if constexpr (sizeof...(Us) == 1) return (!is_same_v<remove_cvref_t<Us>, L> && ...);
  else if constexpr (sizeof...(Us) == 2 || sizeof...(Us) == 3)
    return !is_same_v<remove_cvref_t<typename __ftl_nth<0, Us...>::type>, allocator_arg_t> || !__ftl_tup_alloc<L>;
  else return true;
}
template <class T0, class T1, class X, class Y> constexpr bool __ftl_tup_pas = is_assignable_v<T0&, X> && is_assignable_v<T1&, Y>;
template <class T0, class T1, class X, class Y>
constexpr bool __ftl_tup_pnx = is_nothrow_assignable_v<T0&, X> && is_nothrow_assignable_v<T1&, Y>;
template <class L, class... Us> struct __ftl_tup_ctor { static constexpr bool ok = false, conv = false, nx = false; };
template <class... Ts, class... Us> struct __ftl_tup_ctor<tuple<Ts...>, Us...> {
  template <int W> static constexpr bool f() {
    if constexpr (sizeof...(Ts) != sizeof...(Us)) return false;
    else if constexpr (W == 0) return (is_constructible_v<Ts, Us> && ...);
    else if constexpr (W == 1) return (is_convertible_v<Us, Ts> && ...);
    else return (is_nothrow_constructible_v<Ts, Us> && ...);
  }
  static constexpr bool ok = f<0>(), conv = f<1>(), nx = f<2>();
};
template <int K, class U> using __ftl_tup_q = conditional_t<K == 0, U&, conditional_t<K == 1, const U&, conditional_t<K == 2, U&&, const U&&>>>;
template <class T, int K, class O, bool Same = false> struct __ftl_tup_from { static constexpr bool ok = false, conv = false, nx = false; };
template <class... Ts, int K, class... Us, bool Same> struct __ftl_tup_from<tuple<Ts...>, K, tuple<Us...>, Same> {
  using C = __ftl_tup_ctor<tuple<Ts...>, __ftl_tup_q<K, Us>...>;
  using S = __ftl_tup_q<K, tuple<Us...>>;
  static constexpr bool one() {
    if constexpr (sizeof...(Ts) != 1 || sizeof...(Us) != 1) {
      if constexpr (is_same_v<tuple<Ts...>, tuple<Us...>>) return Same || ((K == 0 || K == 3) && (is_class_v<Ts> || ...));
      else return true;
    } else return !(is_same_v<Ts, Us> && ...) && !(is_convertible_v<S, Ts> || ...) && !(is_constructible_v<Ts, S> || ...);
  }
  static constexpr bool ok = C::ok && one(), conv = C::conv, nx = C::nx;
};
template <class... Ts, int K, class X, class Y, bool Same> struct __ftl_tup_from<tuple<Ts...>, K, pair<X, Y>, Same>
    : __ftl_tup_ctor<tuple<Ts...>, __ftl_tup_q<K, X>, __ftl_tup_q<K, Y>> {};
template <class T, unsigned long> using __ftl_repeat_type = T;
template <class L, class Q, class I> struct __ftl_tup_arr;
template <class L, class Q, unsigned long... I> struct __ftl_tup_arr<L, Q, index_sequence<I...>> : __ftl_tup_ctor<L, __ftl_repeat_type<Q, I>...> {};
template <class... Ts, int K, class U, unsigned long N, bool Same> struct __ftl_tup_from<tuple<Ts...>, K, array<U, N>, Same>
    : __ftl_tup_arr<tuple<Ts...>, __ftl_tup_q<K, U>, make_index_sequence<N>> {};
template <class O> constexpr int __ftl_tup_k = is_lvalue_reference_v<O> ? (is_const_v<remove_reference_t<O>> ? 1 : 0) : (is_const_v<O> ? 3 : 2);
template <class T, class O, class F, int K> struct __ftl_tup_srck : F {
  static constexpr int k = K;
  static constexpr bool f() {
    if constexpr (!F::ok || K == __ftl_tup_k<O>) return F::ok;
    else return !is_same_v<remove_cvref_t<O>, T> && !(__ftl_tup_ctor<T, O&&>::ok && (__ftl_tup_ctor<T, O&&>::conv || !F::conv));
  }
  static constexpr bool ok = f();
};
template <class... U> tuple<U...> __ftl_tup_base(const tuple<U...>*);
template <class X, class Y> pair<X, Y> __ftl_tup_base(const pair<X, Y>*);
template <class X> struct __ftl_tup_bs { using type = X; };
template <class X> requires requires { __ftl_tup_base((X*)nullptr); } struct __ftl_tup_bs<X> { using type = decltype(__ftl_tup_base((X*)nullptr)); };
template <class O> using __ftl_tup_bt = typename __ftl_tup_bs<remove_cvref_t<O>>::type;
template <class T, class O, bool Same = false, int K = __ftl_tup_k<O>, class F = __ftl_tup_from<T, K, __ftl_tup_bt<O>, Same>>
struct __ftl_tup_src : conditional_t<F::ok || K == 1, __ftl_tup_srck<T, O, F, K>, __ftl_tup_src<T, O, Same, (K == 2 ? 3 : 1)>> {};
template <class T, class O, bool Own = is_same_v<remove_cvref_t<O>, T> && (__ftl_tup_k<O> == 1 || __ftl_tup_k<O> == 2)>
struct __ftl_tup_src1 : __ftl_tup_src<T, O> {};
template <class T, class O> struct __ftl_tup_src1<T, O, true> { static constexpr bool ok = false, conv = false, nx = false; };
template <class... Ts> struct tuple {
  using __ftl_lazy_members = void;
  using __ftl_relocatable = void;
  using __ftl_member_swap = void;
  Ts... __;
  tuple(const tuple&) = default;
  tuple(tuple&&) = default;
  tuple& operator=(const tuple& o) noexcept((is_nothrow_copy_assignable_v<Ts> && ...)) requires((is_copy_assignable_v<Ts> && ...)) {
    __assign(o, make_index_sequence<sizeof...(Ts)>{});
    return *this;
  }
  tuple& operator=(tuple&& o) noexcept((is_nothrow_move_assignable_v<Ts> && ...)) requires((is_move_assignable_v<Ts> && ...)) {
    __assign(static_cast<tuple&&>(o), make_index_sequence<sizeof...(Ts)>{});
    return *this;
  }
  explicit(!(__ftl_tup_impdef<Ts> && ...)) tuple() noexcept((is_nothrow_default_constructible_v<Ts> && ...))
    requires(sizeof...(Ts) >= 1 && (is_default_constructible_v<Ts> && ...)) : __()... {}
  tuple() requires(sizeof...(Ts) == 0) = default;
  explicit(!(is_convertible_v<const Ts&, Ts> && ...)) tuple(const Ts&... __a) noexcept((is_nothrow_copy_constructible_v<Ts> && ...))
    requires(sizeof...(Ts) >= 1 && (is_copy_constructible_v<Ts> && ...)) : __(__a)... {}
  template <class... Us> requires(sizeof...(Us) >= 1 && __ftl_tup_us<tuple, Us...>() && __ftl_tup_ctor<tuple, Us&&...>::ok)
  explicit(!__ftl_tup_ctor<tuple, Us&&...>::conv) tuple(Us&&... __u) noexcept(__ftl_tup_ctor<tuple, Us&&...>::nx) : __(static_cast<Us&&>(__u))... {}
  template <class O, unsigned long... I> tuple(__ftl_tup_tag, O&& o, index_sequence<I...>) : __(__builtin_ftl_field<I>(static_cast<O&&>(o)))... {}
  template <class O, class S = __ftl_tup_src1<tuple, O>> requires(S::ok && (is_same_v<__ftl_tup_bt<O>, remove_cvref_t<O>> || !requires(O&& o) { o.operator tuple(); })) explicit(!S::conv) tuple(O&& o) noexcept(S::nx)
      : tuple(__ftl_tup_tag{}, static_cast<__ftl_tup_q<S::k, __ftl_tup_bt<O>>>(o), make_index_sequence<sizeof...(Ts)>{}) {}
  template <class A> requires(__ftl_tup_alloc<tuple> && (is_default_constructible_v<Ts> && ...))
  explicit(!(__ftl_tup_impdef<Ts> && ...)) tuple(allocator_arg_t, const A& a) : __(__ftl_make_ua<Ts>(a))... {}
  template <class A> requires(__ftl_tup_alloc<tuple> && sizeof...(Ts) >= 1 && (is_copy_constructible_v<Ts> && ...))
  explicit(!(is_convertible_v<const Ts&, Ts> && ...)) tuple(allocator_arg_t, const A& a, const Ts&... __x)
      : __(__ftl_make_ua<Ts>(a, __x))... {}
  template <class A, class... Us>
    requires(__ftl_tup_alloc<tuple> && sizeof...(Us) >= 1 && __ftl_tup_ctor<tuple, Us&&...>::ok && __ftl_tup_us<tuple, Us...>())
  explicit(!__ftl_tup_ctor<tuple, Us&&...>::conv) tuple(allocator_arg_t, const A& a, Us&&... __u)
      : __(__ftl_make_ua<Ts>(a, static_cast<Us&&>(__u)))... {}
  template <class A, class O, unsigned long... I>
  tuple(__ftl_tup_tag, const A& a, O&& o, index_sequence<I...>) : __(__ftl_make_ua<Ts>(a, __builtin_ftl_field<I>(static_cast<O&&>(o))))... {}
  template <class A> requires(__ftl_tup_alloc<tuple>)
  tuple(allocator_arg_t, const A& a, const tuple& o) : tuple(__ftl_tup_tag{}, a, o, make_index_sequence<sizeof...(Ts)>{}) {}
  template <class A> requires(__ftl_tup_alloc<tuple>)
  tuple(allocator_arg_t, const A& a, tuple&& o) : tuple(__ftl_tup_tag{}, a, static_cast<tuple&&>(o), make_index_sequence<sizeof...(Ts)>{}) {}
  template <class A, class O, class S = __ftl_tup_src<tuple, O, true>> requires(__ftl_tup_alloc<tuple> && S::ok && (is_same_v<__ftl_tup_bt<O>, remove_cvref_t<O>> || !requires(O&& o) { o.operator tuple(); }))
  explicit(!S::conv) tuple(allocator_arg_t, const A& a, O&& o)
      : tuple(__ftl_tup_tag{}, a, static_cast<__ftl_tup_q<S::k, __ftl_tup_bt<O>>>(o), make_index_sequence<sizeof...(Ts)>{}) {}
  template <class X, unsigned long... I> static void __swap(X& a, X& b, index_sequence<I...>) {
    (__ftl_adl_swap(__builtin_ftl_field<I>(a), __builtin_ftl_field<I>(b)), ...);
  }
  bool operator==(const tuple& o) const requires(__ftl_eq_ok<Ts, Ts> && ...) { return __ftl_tup_eq<0>(*this, o); }
  bool operator<(const tuple& o) const { return __ftl_tup_lt<0>(*this, o); }
  auto operator<=>(const tuple& o) const {
    constexpr int k = __ftl_cmp_max<decltype(__ftl_tup3w(declval<const Ts&>(), declval<const Ts&>()))...>();
    using R = conditional_t<k == 0, strong_ordering, conditional_t<k == 1, weak_ordering, partial_ordering>>;
    return __ftl_tup_cmp<R, 0>(*this, o);
  }
  void swap(tuple& o) noexcept((is_nothrow_swappable_v<Ts> && ...)) requires((is_swappable_v<Ts> && ...)) { __swap(*this, o, make_index_sequence<sizeof...(Ts)>{}); }
  friend void swap(tuple& x, tuple& y) noexcept((is_nothrow_swappable_v<Ts> && ...))
    requires(!(__ftl_movable_v<Ts> && ...) && (is_swappable_v<Ts> && ...)) { x.swap(y); }
  void swap(const tuple& o) const noexcept((is_nothrow_swappable_v<const Ts> && ...))
    requires((is_swappable_v<const Ts> && ...)) { __swap(*this, o, make_index_sequence<sizeof...(Ts)>{}); }
  friend void swap(const tuple& x, const tuple& y) noexcept((is_nothrow_swappable_v<const Ts> && ...))
    requires((is_swappable_v<const Ts> && ...)) { x.swap(y); }
  template <class X, class Y> requires(sizeof...(Ts) == 2 && __ftl_tup_pas<Ts..., const X&, const Y&>)
  tuple& operator=(const pair<X, Y>& p) noexcept(__ftl_tup_pnx<Ts..., const X&, const Y&>) {
    __builtin_ftl_field<0>(*this) = p.first;
    __builtin_ftl_field<1>(*this) = p.second;
    return *this;
  }
  template <class O, unsigned long... I> void __assign(O&& o, index_sequence<I...>) {
    ((__builtin_ftl_field<I>(*this) = __builtin_ftl_field<I>(static_cast<O&&>(o))), ...);
  }
  template <class... Us> requires(!is_same_v<tuple<Us...>, tuple> && __ftl_tup_asv<tuple, tuple<Us...>, true>::ok())
  tuple& operator=(const tuple<Us...>& o) noexcept(__ftl_tup_asv<tuple, tuple<Us...>, true, true>::ok()) {
    __assign(o, make_index_sequence<sizeof...(Ts)>{});
    return *this;
  }
  template <class... Us> requires(!is_same_v<tuple<Us...>, tuple> && __ftl_tup_asv<tuple, tuple<Us...>, false>::ok())
  tuple& operator=(tuple<Us...>&& o) noexcept(__ftl_tup_asv<tuple, tuple<Us...>, false, true>::ok()) {
    __assign(static_cast<tuple<Us...>&&>(o), make_index_sequence<sizeof...(Ts)>{});
    return *this;
  }
  template <class X, class Y> requires(sizeof...(Ts) == 2 && __ftl_tup_pas<Ts..., X&&, Y&&>)
  tuple& operator=(pair<X, Y>&& p) noexcept(__ftl_tup_pnx<Ts..., X&&, Y&&>) {
    __builtin_ftl_field<0>(*this) = static_cast<X&&>(p.first);
    __builtin_ftl_field<1>(*this) = static_cast<Y&&>(p.second);
    return *this;
  }
  template <class O, unsigned long... I> void __cassign(O&& o, index_sequence<I...>) const {
    ((__builtin_ftl_field<I>(*this) = __builtin_ftl_field<I>(static_cast<O&&>(o))), ...);
  }
  template <class... Us> requires(__ftl_tup_casv<tuple<Ts...>, tuple<Us...>, true>::ok())
  const tuple& operator=(const tuple<Us...>& o) const {
    __cassign(o, make_index_sequence<sizeof...(Ts)>{});
    return *this;
  }
  template <class... Us> requires(__ftl_tup_casv<tuple<Ts...>, tuple<Us...>, false>::ok())
  const tuple& operator=(tuple<Us...>&& o) const {
    __cassign(static_cast<tuple<Us...>&&>(o), make_index_sequence<sizeof...(Ts)>{});
    return *this;
  }
  template <class U, unsigned long N> requires(N == sizeof...(Ts) && (is_assignable_v<Ts&, const U&> && ...))
  tuple& operator=(const array<U, N>& o) {
    __assign(o, make_index_sequence<N>{});
    return *this;
  }
  template <class U, unsigned long N> requires(N == sizeof...(Ts) && (is_assignable_v<Ts&, U&&> && ...))
  tuple& operator=(array<U, N>&& o) {
    __assign(static_cast<array<U, N>&&>(o), make_index_sequence<N>{});
    return *this;
  }
  template <class U, unsigned long N> requires(N == sizeof...(Ts) && (is_assignable_v<const Ts&, const U&> && ...))
  const tuple& operator=(const array<U, N>& o) const {
    __cassign(o, make_index_sequence<N>{});
    return *this;
  }
  template <class U, unsigned long N> requires(N == sizeof...(Ts) && (is_assignable_v<const Ts&, U&&> && ...))
  const tuple& operator=(array<U, N>&& o) const {
    __cassign(static_cast<array<U, N>&&>(o), make_index_sequence<N>{});
    return *this;
  }
  template <class X, class Y> requires(__ftl_tup_const_assignable<tuple<Ts...>, const X&, const Y&>::ok())
  const tuple& operator=(const pair<X, Y>& p) const {
    __builtin_ftl_field<0>(*this) = p.first;
    __builtin_ftl_field<1>(*this) = p.second;
    return *this;
  }
  template <class X, class Y> requires(__ftl_tup_const_assignable<tuple<Ts...>, X&&, Y&&>::ok())
  const tuple& operator=(pair<X, Y>&& p) const {
    __builtin_ftl_field<0>(*this) = static_cast<X&&>(p.first);
    __builtin_ftl_field<1>(*this) = static_cast<Y&&>(p.second);
    return *this;
  }
};
template <unsigned long I, class... Ts>
constexpr typename __ftl_nth<I, Ts...>::type& get(tuple<Ts...>& t) noexcept { return __builtin_ftl_field<I>(t); }
template <unsigned long I, class... Ts>
constexpr const typename __ftl_nth<I, Ts...>::type& get(const tuple<Ts...>& t) noexcept { return __builtin_ftl_field<I>(t); }
template <unsigned long I, class... Ts>
constexpr typename __ftl_nth<I, Ts...>::type&& get(tuple<Ts...>&& t) noexcept { return __builtin_ftl_field<I>(static_cast<tuple<Ts...>&&>(t)); }
template <unsigned long I, class... Ts>
constexpr const typename __ftl_nth<I, Ts...>::type&& get(const tuple<Ts...>&& t) noexcept {
  return __builtin_ftl_field<I>(static_cast<const tuple<Ts...>&&>(t));
}
template <class T, class... Ts> constexpr bool __ftl_tup_one = ((is_same_v<T, Ts> ? 1 : 0) + ... + 0) == 1;
template <class T, class... Ts> constexpr enable_if_t<__ftl_tup_one<T, Ts...>, T>& get(tuple<Ts...>& t) noexcept { return std::get<T>(t); }
template <class T, class... Ts> constexpr const enable_if_t<__ftl_tup_one<T, Ts...>, T>& get(const tuple<Ts...>& t) noexcept { return std::get<T>(t); }
template <class T, class... Ts>
constexpr enable_if_t<__ftl_tup_one<T, Ts...>, T>&& get(tuple<Ts...>&& t) noexcept { return std::get<T>(static_cast<tuple<Ts...>&&>(t)); }
template <class T, class... Ts>
constexpr const enable_if_t<__ftl_tup_one<T, Ts...>, T>&& get(const tuple<Ts...>&& t) noexcept { return std::get<T>(static_cast<const tuple<Ts...>&&>(t)); }
template <class A, class X, class Y> tuple(allocator_arg_t, A, pair<X, Y>) -> tuple<X, Y>;
template <class A, class... Us> tuple(allocator_arg_t, A, tuple<Us...>) -> tuple<Us...>;
template <class A, class... Us> tuple(allocator_arg_t, A, Us...) -> tuple<Us...>;
template <class X, class Y> tuple(pair<X, Y>) -> tuple<X, Y>;
template <class... Us> tuple(Us...) -> tuple<Us...>;
template <unsigned long I, class A, class B> bool __ftl_tup_eq(const A& a, const B& b) {
  if constexpr (I == __ftl_tuple_size<A>) return true;
  else return __builtin_ftl_field<I>(a) == __builtin_ftl_field<I>(b) && __ftl_tup_eq<I + 1>(a, b);
}
template <unsigned long I, class A, class B> bool __ftl_tup_lt(const A& a, const B& b) {
  if constexpr (I == __ftl_tuple_size<A>) return false;
  else {
    if (int c = __ftl_lt_step(__builtin_ftl_field<I>(a), __builtin_ftl_field<I>(b))) return c < 0;
    return __ftl_tup_lt<I + 1>(a, b);
  }
}
template <class... T, class... U>
bool operator==(const tuple<T...>& a, const tuple<U...>& b) requires(sizeof...(T) == sizeof...(U) && !is_same_v<tuple<T...>, tuple<U...>>) && (__ftl_eq_ok<T, U> && ...) { return __ftl_tup_eq<0>(a, b); }
template <class... T, class... U> requires(sizeof...(T) == sizeof...(U) && !is_same_v<tuple<T...>, tuple<U...>>)
bool operator!=(const tuple<T...>& a, const tuple<U...>& b) { return !__ftl_tup_eq<0>(a, b); }
template <class... T, class... U> requires(sizeof...(T) == sizeof...(U) && !is_same_v<tuple<T...>, tuple<U...>>)
bool operator<(const tuple<T...>& a, const tuple<U...>& b) { return __ftl_tup_lt<0>(a, b); }
template <class... T, class... U> requires(sizeof...(T) == sizeof...(U) && !is_same_v<tuple<T...>, tuple<U...>>)
bool operator>(const tuple<T...>& a, const tuple<U...>& b) { return __ftl_tup_lt<0>(b, a); }
template <class... T, class... U> requires(sizeof...(T) == sizeof...(U) && !is_same_v<tuple<T...>, tuple<U...>>)
bool operator<=(const tuple<T...>& a, const tuple<U...>& b) {
  if constexpr (requires { (a <=> b) <= 0; }) return (a <=> b) <= 0;
  else return !__ftl_tup_lt<0>(b, a);
}
template <class... T, class... U> requires(sizeof...(T) == sizeof...(U) && !is_same_v<tuple<T...>, tuple<U...>>)
bool operator>=(const tuple<T...>& a, const tuple<U...>& b) {
  if constexpr (requires { (a <=> b) >= 0; }) return (a <=> b) >= 0;
  else return !__ftl_tup_lt<0>(a, b);
}
template <class R, unsigned long I, class A, class B> R __ftl_tup_cmp(const A& a, const B& b) {
  if constexpr (I == __ftl_tuple_size<A>) return R(strong_ordering::equal);
  else if (R c = __ftl_tup3w(__builtin_ftl_field<I>(a), __builtin_ftl_field<I>(b)); c != 0) return c;
  else return __ftl_tup_cmp<R, I + 1>(a, b);
}
template <class... T, class... U> requires(sizeof...(T) == sizeof...(U) && !is_same_v<tuple<T...>, tuple<U...>>)
auto operator<=>(const tuple<T...>& a, const tuple<U...>& b) {
  constexpr int k = __ftl_cmp_max<decltype(__ftl_tup3w(declval<const T&>(), declval<const U&>()))...>();
  using R = conditional_t<k == 0, strong_ordering, conditional_t<k == 1, weak_ordering, partial_ordering>>;
  return __ftl_tup_cmp<R, 0>(a, b);
}
template <class U> constexpr bool __ftl_pair_or_array = false;
template <class X, class Y> constexpr bool __ftl_pair_or_array<pair<X, Y>> = true;
template <class X, unsigned long N> constexpr bool __ftl_pair_or_array<array<X, N>> = true;
#define __FTL_TL_CMP(X, Y)                                                                                         \
  template <class... T, class U> requires(__ftl_pair_or_array<U> && __ftl_tuple_size<U> == sizeof...(T))          \
  bool operator==(const X& x, const Y& y) { return __ftl_tup_eq<0>(x, y); }                                         \
  template <class... T, class U> requires(__ftl_pair_or_array<U> && __ftl_tuple_size<U> == sizeof...(T))          \
  bool operator<(const X& x, const Y& y) { return __ftl_tup_lt<0>(x, y); }                                          \
  template <class... T, class U> requires(__ftl_pair_or_array<U> && __ftl_tuple_size<U> == sizeof...(T))          \
  bool operator>(const X& x, const Y& y) { return __ftl_tup_lt<0>(y, x); }                                          \
  template <class... T, class U> requires(__ftl_pair_or_array<U> && __ftl_tuple_size<U> == sizeof...(T))          \
  bool operator<=(const X& x, const Y& y) { return !__ftl_tup_lt<0>(y, x); }                                        \
  template <class... T, class U> requires(__ftl_pair_or_array<U> && __ftl_tuple_size<U> == sizeof...(T))          \
  bool operator>=(const X& x, const Y& y) { return !__ftl_tup_lt<0>(x, y); }
__FTL_TL_CMP(tuple<T...>, U)
__FTL_TL_CMP(U, tuple<T...>)
#undef __FTL_TL_CMP
template <class A, class B, unsigned long... I> constexpr int __ftl_tl_cat(index_sequence<I...>) {
  return __ftl_cmp_max<decltype(__ftl_tup3w(__builtin_ftl_field<I>(declval<const A&>()), __builtin_ftl_field<I>(declval<const B&>())))...>();
}
template <class... T, class U> requires(__ftl_pair_or_array<U> && __ftl_tuple_size<U> == sizeof...(T))
auto operator<=>(const tuple<T...>& x, const U& y) {
  constexpr int k = __ftl_tl_cat<tuple<T...>, U>(make_index_sequence<sizeof...(T)>{});
  using R = conditional_t<k == 0, strong_ordering, conditional_t<k == 1, weak_ordering, partial_ordering>>;
  return __ftl_tup_cmp<R, 0>(x, y);
}
template <class... Ts> tuple<typename __ftl_mkp<decay_t<Ts>>::type...> make_tuple(Ts&&... __x) {
  return tuple<typename __ftl_mkp<decay_t<Ts>>::type...>(static_cast<Ts&&>(__x)...);
}
struct __ftl_ignore_t {
  template <class T> constexpr const __ftl_ignore_t& operator=(const T&) const noexcept { return *this; }
};
inline constexpr __ftl_ignore_t ignore{};
template <class... Ts> constexpr tuple<Ts&...> tie(Ts&... __x) noexcept { return tuple<Ts&...>(__x...); }

//@section tuple functional memory memory_resource scoped_allocator map unordered_map ranges mutex thread future
template <class... Ts> struct __ftl_tc_list {};
template <class T> struct __ftl_tc_el;
template <class... Ts> struct __ftl_tc_el<tuple<Ts...>> { using type = __ftl_tc_list<Ts...>; };
template <class X, class Y> struct __ftl_tc_el<pair<X, Y>> { using type = __ftl_tc_list<X, Y>; };
template <class T> class complex;
template <class T> struct __ftl_tc_el<complex<T>> { using type = __ftl_tc_list<T, T>; };
template <class T, class I> struct __ftl_tc_arr;
template <class T, unsigned long... I> struct __ftl_tc_arr<T, index_sequence<I...>> { using type = __ftl_tc_list<__ftl_repeat_type<T, I>...>; };
template <class T, unsigned long N> struct __ftl_tc_el<array<T, N>> : __ftl_tc_arr<T, make_index_sequence<N>> {};
template <class... L> struct __ftl_tc_join { using type = tuple<>; };
template <class... A> struct __ftl_tc_join<__ftl_tc_list<A...>> { using type = tuple<A...>; };
template <class... A, class... B, class... R>
struct __ftl_tc_join<__ftl_tc_list<A...>, __ftl_tc_list<B...>, R...> : __ftl_tc_join<__ftl_tc_list<A..., B...>, R...> {};
template <unsigned long... N> struct __ftl_tc_ix {
  static constexpr unsigned long o(unsigned long k) {
    unsigned long a = 0;
    (void)((k >= N ? (k -= N, ++a, true) : false) && ...);
    return a;
  }
  static constexpr unsigned long i(unsigned long k) {
    (void)((k >= N ? (k -= N, true) : false) && ...);
    return k;
  }
};
template <class R, class X, unsigned long... K, class... T> R __ftl_tc_make(index_sequence<K...>, T&&... __t) {
  tuple<T&&...> a(static_cast<T&&>(__t)...);
  return R(std::get<X::i(K)>(static_cast<typename __ftl_nth<X::o(K), T...>::type&&>(__builtin_ftl_field<X::o(K)>(a)))...);
}
template <class... T> typename __ftl_tc_join<typename __ftl_tc_el<remove_cvref_t<T>>::type...>::type tuple_cat(T&&... __t) {
  using R = typename __ftl_tc_join<typename __ftl_tc_el<remove_cvref_t<T>>::type...>::type;
  if constexpr (__ftl_tuple_size<R> == 0) return R();
  else return __ftl_tc_make<R, __ftl_tc_ix<__ftl_tuple_size<remove_cvref_t<T>>...>>(make_index_sequence<__ftl_tuple_size<R>>{}, static_cast<T&&>(__t)...);
}

//@section optional ranges algorithm inplace_vector
struct nullopt_t {
  enum class __tag : unsigned char { __v };
  constexpr explicit nullopt_t(__tag) {}
};
inline constexpr nullopt_t nullopt = nullopt_t(nullopt_t::__tag::__v);
template <class T> class optional;
template <class U> constexpr bool __ftl_is_opt = false;
template <class U> constexpr bool __ftl_is_opt<optional<U>> = true;
template <class T> constexpr bool __ftl_triv_copy_assign =
    is_trivially_copy_constructible_v<T> && is_trivially_copy_assignable_v<T> && is_trivially_destructible_v<T>;
template <class T> constexpr bool __ftl_triv_move_assign =
    is_trivially_move_constructible_v<T> && is_trivially_move_assignable_v<T> && is_trivially_destructible_v<T>;
struct __ftl_opt_invoke_t {};
template <class T, class W> constexpr bool __ftl_opt_from_any = is_constructible_v<T, W&> || is_constructible_v<T, W&&>
    || is_constructible_v<T, const W&> || is_constructible_v<T, const W&&> || is_convertible_v<W&, T>
    || is_convertible_v<W&&, T> || is_convertible_v<const W&, T> || is_convertible_v<const W&&, T>;
template <class F, class O> concept __ftl_opt_returns = requires { requires is_same_v<remove_cvref_t<decltype(declval<F>()())>, O>; };
template <class T, class W> constexpr bool __ftl_opt_assign_any = is_assignable_v<T&, W&> || is_assignable_v<T&, W&&>
    || is_assignable_v<T&, const W&> || is_assignable_v<T&, const W&&>;
template <class O, class T, bool = __builtin_ftl_cxx26()> struct __ftl_opt_range {};
template <class O, class T> struct __ftl_opt_range<O, T, true> {
  using __ftl_opt_view = void;
  using iterator = T*;
  using const_iterator = const T*;
  T* begin() noexcept { return std::addressof(static_cast<O*>(this)->__v); }
  const T* begin() const noexcept { return std::addressof(static_cast<const O*>(this)->__v); }
  T* end() noexcept { return begin() + static_cast<O*>(this)->__has; }
  const T* end() const noexcept { return begin() + static_cast<const O*>(this)->__has; }
};
template <class T>
class optional : public __ftl_opt_range<optional<T>, T> {
  static_assert(!is_same_v<remove_cv_t<T>, nullopt_t> && !is_same_v<remove_cv_t<T>, in_place_t>);
  using __ftl_lazy_members = void;
  using __ftl_relocatable = void;
  using __ftl_member_swap = void;
 public:
  using value_type = T;
  bool __has;
  union {
    char __none;
    T __v;
  };
  optional() noexcept : __has(false) {}
  optional(nullopt_t) noexcept : __has(false) {}
  template <class Tag, class... A> requires(is_same_v<Tag, in_place_t> && is_constructible_v<T, A...>)
  explicit optional(Tag, A&&... a) noexcept(is_nothrow_constructible_v<T, A...>) : __has(true) { new (std::addressof(__v)) T(static_cast<A&&>(a)...); }
  template <class Tag, class F, class X> requires is_same_v<Tag, __ftl_opt_invoke_t>
  optional(Tag, F&& f, X&& x) : __has(true) {
    new (std::addressof(__v)) T(invoke(static_cast<F&&>(f), static_cast<X&&>(x)));
  }
  template <class U, class... A> requires is_constructible_v<T, initializer_list<U>&, A...>
  explicit optional(in_place_t, initializer_list<U> il, A&&... a) : __has(true) {
    new (std::addressof(__v)) T(il, static_cast<A&&>(a)...);
  }
  template <class U = T> requires(!is_same_v<remove_cvref_t<U>, optional> && !is_same_v<remove_cvref_t<U>, in_place_t>
                                   && !(is_same_v<remove_cv_t<T>, bool> && __ftl_is_opt<remove_cvref_t<U>>)
                                   && is_constructible_v<T, U&&>)
  explicit(!is_convertible_v<U&&, T>) optional(U&& v) noexcept(is_nothrow_constructible_v<T, U&&>) : __has(true) { new (std::addressof(__v)) T(static_cast<U&&>(v)); }
  template <class U> requires(!is_same_v<U, T> && is_constructible_v<T, const U&>
                               && (is_same_v<remove_cv_t<T>, bool> || !__ftl_opt_from_any<T, optional<U>>))
  explicit(!is_convertible_v<const U&, T>) optional(const optional<U>& o) noexcept(is_nothrow_constructible_v<T, const U&>) : __has(o.__has) {
    if (__has) new (std::addressof(__v)) T(o.__v);
  }
  template <class U> requires(!is_same_v<U, T> && is_constructible_v<T, U&&>
                               && (is_same_v<remove_cv_t<T>, bool> || !__ftl_opt_from_any<T, optional<U>>))
  explicit(!is_convertible_v<U&&, T>) optional(optional<U>&& o) noexcept(is_nothrow_constructible_v<T, U&&>) : __has(o.__has) {
    if (__has) new (std::addressof(__v)) T(static_cast<U&&>(o.__v));
  }
  template <class U> requires(!is_same_v<U, T> && is_constructible_v<T, const U&> && is_assignable_v<T&, const U&>
                               && !__ftl_opt_from_any<T, optional<U>> && !__ftl_opt_assign_any<T, optional<U>>)
  optional& operator=(const optional<U>& o) {
    if (__has && o.__has) __v = o.__v;
    else if (o.__has) new (std::addressof(__v)) T(o.__v), __has = true;
    else reset();
    return *this;
  }
  template <class U> requires(!is_same_v<U, T> && is_constructible_v<T, U&&> && is_assignable_v<T&, U&&>
                               && !__ftl_opt_from_any<T, optional<U>> && !__ftl_opt_assign_any<T, optional<U>>)
  optional& operator=(optional<U>&& o) {
    if (__has && o.__has) __v = static_cast<U&&>(o.__v);
    else if (o.__has) new (std::addressof(__v)) T(static_cast<U&&>(o.__v)), __has = true;
    else reset();
    return *this;
  }
  optional(const optional&) requires is_trivially_copy_constructible_v<T> = default;
  optional(const optional& o) requires(!is_trivially_copy_constructible_v<T> && is_copy_constructible_v<T>) : __has(o.__has) {
    if (__has) new (std::addressof(__v)) T(o.__v);
  }
  optional(optional&&) requires is_trivially_move_constructible_v<T> = default;
  optional(optional&& o) noexcept(is_nothrow_move_constructible_v<T>)
    requires(!is_trivially_move_constructible_v<T> && is_move_constructible_v<T>)
      : __has(o.__has) {
    if (__has) new (std::addressof(__v)) T(static_cast<T&&>(o.__v));
  }
  ~optional() requires is_trivially_destructible_v<T> = default;
  ~optional() requires(!is_trivially_destructible_v<T>) {
    if (__has) __v.~T();
  }
  optional& operator=(nullopt_t) noexcept {
    reset();
    return *this;
  }
  optional& operator=(const optional&) requires __ftl_triv_copy_assign<T> = default;
  optional& operator=(const optional& o)
    requires(!__ftl_triv_copy_assign<T> && is_copy_constructible_v<T> && is_copy_assignable_v<T>) {
    if (__has && o.__has) __v = o.__v;
    else if (o.__has) {
      new (std::addressof(__v)) T(o.__v);
      __has = true;
    } else reset();
    return *this;
  }
  optional& operator=(optional&&) requires __ftl_triv_move_assign<T> = default;
  optional& operator=(optional&& o) noexcept(is_nothrow_move_constructible_v<T> && is_nothrow_move_assignable_v<T>)
    requires(!__ftl_triv_move_assign<T> && is_move_constructible_v<T> && is_move_assignable_v<T>) {
    if (__has && o.__has) __v = static_cast<T&&>(o.__v);
    else if (o.__has) {
      new (std::addressof(__v)) T(static_cast<T&&>(o.__v));
      __has = true;
    } else reset();
    return *this;
  }
  template <class U = T> requires(!is_same_v<remove_cvref_t<U>, optional> && !is_same_v<remove_cvref_t<U>, nullopt_t> && !(is_scalar_v<T> && is_same_v<decay_t<U>, T>)
                               && is_constructible_v<T, U> && is_assignable_v<T&, U>)
  optional& operator=(U&& v) {
    if (__has) __v = static_cast<U&&>(v);
    else {
      new (std::addressof(__v)) T(static_cast<U&&>(v));
      __has = true;
    }
    return *this;
  }
  bool has_value() const { return __has; }
  explicit operator bool() const { return __has; }
  T& value() & {
    if (!__has) __ftl_throw_bad_optional();
    return __v;
  }
  const T& value() const& {
    if (!__has) __ftl_throw_bad_optional();
    return __v;
  }
  T&& value() && {
    if (!__has) __ftl_throw_bad_optional();
    return static_cast<T&&>(__v);
  }
  T& operator*() & { return __builtin_ftl_hardened() ? (void)__ftl_hard_index(0, __has) : (void)0, __v; }
  const T& operator*() const& { return __builtin_ftl_hardened() ? (void)__ftl_hard_index(0, __has) : (void)0, __v; }
  T&& operator*() && { return __builtin_ftl_hardened() ? (void)__ftl_hard_index(0, __has) : (void)0, static_cast<T&&>(__v); }
  const T&& operator*() const&& { return __builtin_ftl_hardened() ? (void)__ftl_hard_index(0, __has) : (void)0, static_cast<const T&&>(__v); }
  const T&& value() const&& {
    if (!__has) __ftl_throw_bad_optional();
    return static_cast<const T&&>(__v);
  }
  T* operator->() { return __builtin_ftl_hardened() ? (void)__ftl_hard_index(0, __has) : (void)0, std::addressof(__v); }
  const T* operator->() const { return __builtin_ftl_hardened() ? (void)__ftl_hard_index(0, __has) : (void)0, std::addressof(__v); }
  template <class U = remove_cv_t<T>> T value_or(U&& d) const& {
    static_assert(is_convertible_v<U&&, T>);
    if (__has) return __v;
    return static_cast<T>(static_cast<U&&>(d));
  }
  template <class U = remove_cv_t<T>> T value_or(U&& d) && {
    static_assert(is_convertible_v<U&&, T>);
    if (__has) return static_cast<T&&>(__v);
    return static_cast<T>(static_cast<U&&>(d));
  }
#define __FTL_OPT_OPS(Q, X)                                                                                     \
  template <class F> auto transform(F&& f) Q { return __ftl_opt_transform(X, static_cast<F&&>(f)); }          \
  template <class F> auto and_then(F&& f) Q { return __ftl_opt_and_then(X, static_cast<F&&>(f)); }
  __FTL_OPT_OPS(&, *this)
  __FTL_OPT_OPS(const&, *this)
  __FTL_OPT_OPS(&&, static_cast<optional&&>(*this))
  __FTL_OPT_OPS(const&&, static_cast<const optional&&>(*this))
#undef __FTL_OPT_OPS
  template <class F> requires(is_copy_constructible_v<T> && __ftl_opt_returns<F, optional>) optional or_else(F&& f) const& {
    if (__has) return *this;
    return static_cast<F&&>(f)();
  }
  template <class F> requires(is_move_constructible_v<T> && __ftl_opt_returns<F, optional>)
  optional or_else(F&& f) && {
    if (__has) return static_cast<optional&&>(*this);
    return static_cast<F&&>(f)();
  }
  void reset() {
    if (__has) __v.~T();
    __has = false;
  }
  template <class... A> requires is_constructible_v<T, A...> T& emplace(A&&... a) noexcept(is_nothrow_constructible_v<T, A...>) {
    reset();
    new (std::addressof(__v)) T(static_cast<A&&>(a)...);
    __has = true;
    return __v;
  }
  template <class U, class... A> requires is_constructible_v<T, initializer_list<U>&, A...>
  T& emplace(initializer_list<U> il, A&&... a) {
    reset();
    new (std::addressof(__v)) T(il, static_cast<A&&>(a)...);
    __has = true;
    return __v;
  }
  void swap(optional& o) noexcept(is_nothrow_move_constructible_v<T> && is_nothrow_swappable_v<T>) {
    if (__has && o.__has) __ftl_adl_swap(__v, o.__v);
    else if (o.__has) o.swap(*this);
    else if (__has) {
      new (std::addressof(o.__v)) T(static_cast<T&&>(__v));
      __v.~T();
      o.__has = true, __has = false;
    }
  }
  template <class U> requires requires(const T& a, const U& b) { a == b; }
  bool operator==(const optional<U>& o) const { return __has != o.__has ? false : __has ? static_cast<bool>(__v == *o) : true; }
  template <class U> requires requires(const T& a, const U& b) { a != b; }
  bool operator!=(const optional<U>& o) const { return __has != o.__has ? true : __has ? static_cast<bool>(__v != *o) : false; }
  bool operator==(nullopt_t) const { return !__has; }
#define __FTL_OPT_CMP(OP, E)                                                                        \
  template <class U> requires(!__ftl_is_opt<U> && !is_same_v<U, nullopt_t>                       \
                              && requires(const T& a, const U& b) { a OP b; })                \
  bool operator OP(const U& v) const { return E; }
  __FTL_OPT_CMP(==, __has ? static_cast<bool>(__v == v) : false)
  __FTL_OPT_CMP(!=, __has ? static_cast<bool>(__v != v) : true)
  __FTL_OPT_CMP(<, __has ? static_cast<bool>(__v < v) : true)
  __FTL_OPT_CMP(>, __has ? static_cast<bool>(__v > v) : false)
  __FTL_OPT_CMP(<=, __has ? static_cast<bool>(__v <= v) : true)
  __FTL_OPT_CMP(>=, __has ? static_cast<bool>(__v >= v) : false)
};
template <class T> optional(T) -> optional<T>;
template <class T> class optional<T&> {
 public:
  using value_type = T;
  T* __p = nullptr;
  bool __has = false;
  optional() noexcept {}
  optional(nullopt_t) noexcept {}
  template <class U> requires(!is_same_v<remove_cvref_t<U>, optional> && !is_same_v<remove_cvref_t<U>, in_place_t>
                              && is_constructible_v<T&, U>)
  explicit(!is_convertible_v<U, T&>) optional(U&& u) noexcept : __p(std::addressof(static_cast<T&>(u))), __has(true) {}
  template <class U> explicit optional(in_place_t, U&& u) noexcept : __p(std::addressof(static_cast<T&>(u))), __has(true) {}
  optional& operator=(nullopt_t) noexcept {
    reset();
    return *this;
  }
  template <class U> T& emplace(U&& u) noexcept {
    __p = std::addressof(static_cast<T&>(u)), __has = true;
    return *__p;
  }
  T* operator->() const noexcept { return __p; }
  T& operator*() const noexcept { return *__p; }
  explicit operator bool() const noexcept { return __has; }
  bool has_value() const noexcept { return __has; }
  T& value() const {
    if (!__has) __ftl_throw_bad_optional();
    return *__p;
  }
  template <class U = remove_cv_t<T>> remove_cv_t<T> value_or(U&& u) const { return __has ? *__p : static_cast<remove_cv_t<T>>(static_cast<U&&>(u)); }
  void reset() noexcept { __p = nullptr, __has = false; }
  void swap(optional& o) noexcept {
    optional t = *this;
    *this = o, o = t;
  }
  bool operator==(nullopt_t) const { return !__has; }
  template <class U> requires requires(const T& a, const U& b) { a == b; }
  bool operator==(const optional<U>& o) const { return __has != o.__has ? false : __has ? static_cast<bool>(*__p == *o) : true; }
  __FTL_OPT_CMP(==, __has ? static_cast<bool>(*__p == v) : false)
  __FTL_OPT_CMP(!=, __has ? static_cast<bool>(*__p != v) : true)
  __FTL_OPT_CMP(<, __has ? static_cast<bool>(*__p < v) : true)
  __FTL_OPT_CMP(>, __has ? static_cast<bool>(*__p > v) : false)
  __FTL_OPT_CMP(<=, __has ? static_cast<bool>(*__p <= v) : true)
  __FTL_OPT_CMP(>=, __has ? static_cast<bool>(*__p >= v) : false)
#undef __FTL_OPT_CMP
};
template <class U, class T> requires(!__ftl_is_opt<U> && !is_same_v<U, nullopt_t> && requires(const U& v, const optional<T>& o) { v == *o; })
bool operator==(const U& v, const optional<T>& o) { return o.__has ? static_cast<bool>(v == *o) : false; }
template <class U, class T> requires(!__ftl_is_opt<U> && !is_same_v<U, nullopt_t> && requires(const U& v, const optional<T>& o) { v != *o; })
bool operator!=(const U& v, const optional<T>& o) { return o.__has ? static_cast<bool>(v != *o) : true; }
template <class U, class T> requires(!__ftl_is_opt<U> && !is_same_v<U, nullopt_t> && requires(const U& v, const optional<T>& o) { v < *o; })
bool operator<(const U& v, const optional<T>& o) { return o.__has ? static_cast<bool>(v < *o) : false; }
template <class U, class T> requires(!__ftl_is_opt<U> && !is_same_v<U, nullopt_t> && requires(const U& v, const optional<T>& o) { v > *o; })
bool operator>(const U& v, const optional<T>& o) { return o.__has ? static_cast<bool>(v > *o) : true; }
template <class U, class T> requires(!__ftl_is_opt<U> && !is_same_v<U, nullopt_t> && requires(const U& v, const optional<T>& o) { v <= *o; })
bool operator<=(const U& v, const optional<T>& o) { return o.__has ? static_cast<bool>(v <= *o) : false; }
template <class U, class T> requires(!__ftl_is_opt<U> && !is_same_v<U, nullopt_t> && requires(const U& v, const optional<T>& o) { v >= *o; })
bool operator>=(const U& v, const optional<T>& o) { return o.__has ? static_cast<bool>(v >= *o) : true; }
template <class T, class U> requires requires(const T& a, const U& b) { a < b; }
bool operator<(const optional<T>& x, const optional<U>& y) { return y.__has && (!x.__has || *x < *y); }
template <class T, class U> requires requires(const T& a, const U& b) { a > b; }
bool operator>(const optional<T>& x, const optional<U>& y) { return x.__has && (!y.__has || *x > *y); }
template <class T, class U> requires requires(const T& a, const U& b) { a <= b; }
bool operator<=(const optional<T>& x, const optional<U>& y) { return !x.__has || (y.__has && *x <= *y); }
template <class T, class U> requires requires(const T& a, const U& b) { a >= b; }
bool operator>=(const optional<T>& x, const optional<U>& y) { return !y.__has || (x.__has && *x >= *y); }
template <class T, class U> requires three_way_comparable_with<T, U>
compare_three_way_result_t<T, U> operator<=>(const optional<T>& x, const optional<U>& y) {
  if (x.__has && y.__has) return *x <=> *y;
  return x.__has <=> y.__has;
}
template <class T> strong_ordering operator<=>(const optional<T>& x, nullopt_t) { return x.__has <=> false; }
template <class T, class U> requires(!__ftl_is_opt<U> && three_way_comparable_with<T, U>)
compare_three_way_result_t<T, U> operator<=>(const optional<T>& x, const U& v) {
  return x.__has ? *x <=> v : strong_ordering::less;
}
template <class T> optional<decay_t<T>> make_optional(T&& v) { return optional<decay_t<T>>(static_cast<T&&>(v)); }
template <class T, class... A> optional<T> make_optional(A&&... a) { return optional<T>(in_place, static_cast<A&&>(a)...); }
template <class T, class U, class... A> optional<T> make_optional(initializer_list<U> il, A&&... a) {
  return optional<T>(in_place, il, static_cast<A&&>(a)...);
}
template <class T> requires is_invocable_v<hash<remove_const_t<T>>, const T&>
unsigned long __ftl_hash(const optional<T>& o) noexcept(noexcept(hash<remove_const_t<T>>()(o.__v))) {
  return o.__has ? hash<remove_const_t<T>>()(o.__v) : (unsigned long)-3333;
}
template <class O, class F> auto __ftl_opt_transform(O&& o, F&& f) {
  using I = decltype(invoke(static_cast<F&&>(f), static_cast<O&&>(o).__v));
  if constexpr (is_lvalue_reference_v<I>) {
    static_assert(__builtin_ftl_cxx26(), "transform to a reference needs C++26");
    if (o.__has) return optional<I>(invoke(static_cast<F&&>(f), static_cast<O&&>(o).__v));
    return optional<I>();
  } else {
    using R = remove_cvref_t<I>;
    if (o.__has) return optional<R>(__ftl_opt_invoke_t{}, static_cast<F&&>(f), static_cast<O&&>(o).__v);
    return optional<R>();
  }
}
template <class O, class F> auto __ftl_opt_and_then(O&& o, F&& f) {
  using R = remove_cvref_t<decltype(invoke(static_cast<F&&>(f), static_cast<O&&>(o).__v))>;
  static_assert(__ftl_is_opt<R>, "and_then needs a function that returns an optional");
  if (o.__has) return invoke(static_cast<F&&>(f), static_cast<O&&>(o).__v);
  return R();
}
